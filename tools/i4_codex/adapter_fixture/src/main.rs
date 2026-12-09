//! Public, model-free checks against the actual adapter source.
#![allow(dead_code)]

use std::collections::BTreeMap;
use std::path::{Path, PathBuf};
use std::sync::{Arc, Mutex};
use std::time::Duration;

use serde_json::{Value, json};
use tokio::io::{AsyncBufReadExt, AsyncWriteExt, BufReader};
use tokio::net::{UnixListener, UnixStream};
use tokio::sync::{Notify, oneshot};
use tracing::field::{Field, Visit};
use tracing::{Event, Subscriber};
use tracing_subscriber::{Layer, Registry, layer::Context, prelude::*};

// These stand in only for the host types the adapter references.
#[derive(Debug)]
enum FunctionCallError {
    RespondToModel(String),
}
enum ToolCallSource {
    Direct,
    DirectPlaintextMessage,
    CodeMode {},
}
struct Cancellation;
impl Cancellation {
    fn is_cancelled(&self) -> bool { false }
}
struct ToolInvocation {
    source: ToolCallSource,
    tool_name: String,
    call_id: String,
    cancellation_token: Cancellation,
}

#[path = "../../budget_gate.rs"]
mod budget_gate;

type Fields = BTreeMap<String, String>;
struct Capture {
    fields: Mutex<Vec<Fields>>,
    bind_after_not_sent: Option<PathBuf>,
    replacement: Mutex<Option<std::os::unix::net::UnixListener>>,
    rebound: Notify,
}

impl Visit for Visitor<'_> {
    fn record_debug(&mut self, field: &Field, value: &dyn std::fmt::Debug) {
        self.0.insert(field.name().into(), format!("{value:?}"));
    }
    fn record_str(&mut self, field: &Field, value: &str) {
        self.0.insert(field.name().into(), value.into());
    }
}

struct Visitor<'a>(&'a mut Fields);
struct CaptureLayer(Arc<Capture>);
impl<S: Subscriber> Layer<S> for CaptureLayer {
    fn on_event(&self, event: &Event<'_>, _: Context<'_, S>) {
        if event.metadata().target() != "kit.i4.dispatch" {
            return;
        }
        let mut fields = Fields::new();
        event.record(&mut Visitor(&mut fields));
        let bind = self.0.bind_after_not_sent.as_ref();
        if fields.get("stage").is_some_and(|x| x == "enter")
            && fields.get("outcome").is_some_and(|x| x == "not_sent")
            && let Some(path) = bind
        {
            // Bind only after the adapter has observed a definite connect failure.
            // The distinct abandonment request can now be received.
            let listener = std::os::unix::net::UnixListener::bind(path).unwrap();
            listener.set_nonblocking(true).unwrap();
            assert!(self.0.replacement.lock().unwrap().replace(listener).is_none());
            self.0.rebound.notify_one();
        }
        self.0.fields.lock().unwrap().push(fields);
    }
}

async fn request(listener: &UnixListener, expected: &str) -> (UnixStream, Value) {
    let (stream, _) = tokio::time::timeout(Duration::from_secs(2), listener.accept())
        .await.unwrap().unwrap();
    let mut stream = BufReader::new(stream);
    let mut line = String::new();
    stream.read_line(&mut line).await.unwrap();
    let value: Value = serde_json::from_str(&line).unwrap();
    assert_eq!(value["op"], expected);
    (stream.into_inner(), value)
}

async fn send(mut stream: UnixStream, reply: Value) {
    stream.write_all(format!("{reply}\n").as_bytes()).await.unwrap();
}

async fn no_more_requests(listener: &UnixListener) {
    assert!(tokio::time::timeout(Duration::from_millis(30), listener.accept()).await.is_err());
}

fn row<'a>(fields: &'a Fields, key: &str) -> Option<&'a str> {
    fields.get(key).map(String::as_str)
}

async fn enter_failure(path: &Path, invocation: &ToolInvocation, capture: &Capture, mode: &str) -> usize {
    let listener = UnixListener::bind(path).unwrap();
    let backend = async {
        let (stream, _) = request(&listener, "reserve").await;
        send(stream, json!({"status":"reserved","attempt":1,
                            "ticket":"00000000000000000000000000000000",
                            "remaining_ns":2700000000000u64})).await;
    };
    let (_, permit) = tokio::join!(backend, budget_gate::reserve(invocation));
    let permit = permit.unwrap();
    let listener = if mode == "not_sent" {
        drop(listener);
        std::fs::remove_file(path).unwrap();
        None
    } else {
        Some(listener)
    };
    let backend = async {
        let rebind;
        let listener = if let Some(listener) = listener.as_ref() {
            let (stream, _) = request(listener, "enter").await;
            send(stream, json!({"status":"denied","reason":"test_denial"})).await;
            listener
        } else {
            tokio::time::timeout(Duration::from_secs(2), capture.rebound.notified()).await.unwrap();
            rebind = UnixListener::from_std(capture.replacement.lock().unwrap().take().unwrap()).unwrap();
            &rebind
        };
        let (stream, settle) = request(listener, "abandon").await;
        assert_eq!(settle["attempt"], 1);
        assert_eq!(settle["reason"], mode);
        send(stream, json!({"status":"abandoned","attempt":1})).await;
        no_more_requests(listener).await;
    };
    let (_, entered) = tokio::join!(backend, budget_gate::enter(invocation, &permit));
    assert!(entered.is_err(), "no handler may start");
    drop(permit);
    if mode == "not_sent" { 2 } else { 3 }
}

async fn cancel(path: &Path, invocation: &ToolInvocation, after_send: bool) -> usize {
    let listener = UnixListener::bind(path).unwrap();
    if after_send {
        let (sent, received) = oneshot::channel();
        let peer = tokio::spawn(async move {
            let (_stream, _) = request(&listener, "reserve").await;
            sent.send(()).unwrap();
            no_more_requests(&listener).await;
        });
        let mut reserve = Box::pin(budget_gate::reserve(invocation));
        tokio::select! {
            result = &mut reserve => panic!("unexpected reserve reply: {}", result.is_ok()),
            result = received => result.unwrap(),
        }
        drop(reserve);
        peer.await.unwrap();
        1
    } else {
        drop(budget_gate::reserve(invocation));
        no_more_requests(&listener).await;
        0
    }
}

#[tokio::main(flavor = "current_thread")]
async fn main() {
    let mode = std::env::args().nth(1).unwrap();
    let path = PathBuf::from(std::env::var_os("KIT_I4_SUPERVISOR_SOCKET").unwrap());
    let capture = Arc::new(Capture {
        fields: Mutex::new(Vec::new()),
        bind_after_not_sent: (mode == "not_sent").then(|| path.clone()),
        replacement: Mutex::new(None),
        rebound: Notify::new(),
    });
    let _subscriber = tracing::subscriber::set_default(Registry::default().with(CaptureLayer(capture.clone())));
    let invocation = ToolInvocation {source:ToolCallSource::Direct, tool_name:"public-plan".into(),
        call_id:"public-call".into(), cancellation_token:Cancellation};
    let attempts = match mode.as_str() {
        "not_sent" | "denied" => enter_failure(&path, &invocation, &capture, &mode).await,
        "cancel_before" | "cancel_after" => cancel(&path, &invocation, mode == "cancel_after").await,
        _ => panic!("unknown fixture"),
    };
    let fields = capture.fields.lock().unwrap();
    println!("{}", json!({"fixture":mode,"accepted_requests":attempts,"records":*fields}));
    if mode == "not_sent" || mode == "denied" {
        assert_eq!(fields.len(), 2);
        assert_eq!(row(&fields[0], "stage"), Some("enter"));
        assert_eq!(row(&fields[0], "outcome"), Some(mode.as_str()));
        assert_eq!(row(&fields[1], "stage"), Some("abandon"));
        assert_eq!(row(&fields[1], "outcome"), Some("succeeded"));
        assert_eq!(row(&fields[1], "no_handler_reason"), Some(mode.as_str()));
    } else {
        assert_eq!(fields.len(), 1);
        assert_eq!(row(&fields[0], "stage"), Some("reserve"));
        let outcome = if mode == "cancel_before" { "not_sent" } else { "reply_unknown" };
        assert_eq!(row(&fields[0], "outcome"), Some(outcome));
    }
}
