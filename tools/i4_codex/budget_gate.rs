//! Evaluation-only gate copied into the pinned Codex build by prepare.py.

use std::sync::atomic::{AtomicBool, Ordering};
use std::time::{Duration, Instant};

use serde::Deserialize;
use serde_json::{Value, json};

use super::{FunctionCallError, ToolCallSource, ToolInvocation};

const MAX_MESSAGE: usize = 1024;
const WALL_NS: u64 = 2700 * 1_000_000_000;
const CALL_LIMIT: u64 = 100;

pub(super) struct Attempt {
    id: u64,
    ticket: String,
    accounted: AtomicBool,
    entry_in_flight: AtomicBool,
}

impl Attempt {
    pub(super) fn mark_accounted(&self) {
        self.accounted.store(true, Ordering::Relaxed);
    }

    pub(super) async fn abandon(&self, reason: &'static str) {
        if !self.accounted.swap(true, Ordering::Relaxed) {
            abandon(self.id, &self.ticket, reason).await;
        }
    }
}

impl Drop for Attempt {
    fn drop(&mut self) {
        if !self.accounted.swap(true, Ordering::Relaxed)
            && let Ok(runtime) = tokio::runtime::Handle::try_current()
        {
            // An abruptly cancelled future cannot await settlement. An absent
            // settlement keeps the independent ledger unresolved.
            let id = self.id;
            let ticket = std::mem::take(&mut self.ticket);
            let reason = if self.entry_in_flight.load(Ordering::Relaxed) {
                "reply_unknown"
            } else {
                "cancelled"
            };
            runtime.spawn(async move { abandon(id, &ticket, reason).await });
        }
    }
}

#[derive(Deserialize)]
#[serde(tag = "status", rename_all = "snake_case", deny_unknown_fields)]
enum Reply {
    Reserved {
        attempt: u64,
        ticket: String,
        remaining_ns: u64,
    },
    EntryGranted {
        attempt: u64,
        remaining_ns: u64,
    },
    Abandoned {
        attempt: u64,
    },
    Denied {
        reason: String,
    },
}

#[derive(Debug)]
enum Delivery {
    NotSent,
    ReplyUnknown,
}

impl Delivery {
    fn reason(&self) -> &'static str {
        match self {
            Self::NotSent => "not_sent",
            Self::ReplyUnknown => "reply_unknown",
        }
    }
}

struct Transport {
    stage: &'static str,
    attempt: Option<u64>,
    pending: Option<Delivery>,
}

impl Transport {
    fn new(stage: &'static str, attempt: Option<u64>) -> Self {
        Self { stage, attempt, pending: Some(Delivery::NotSent) }
    }

    fn writing(&mut self) {
        self.pending = Some(Delivery::ReplyUnknown);
    }

    fn finish(&mut self, outcome: Option<&'static str>) {
        self.pending = None;
        if let Some(outcome) = outcome {
            report(self.stage, self.attempt, outcome);
        }
    }
}

impl Drop for Transport {
    fn drop(&mut self) {
        if let Some(pending) = &self.pending {
            report(self.stage, self.attempt, pending.reason());
        }
    }
}

fn blocked() -> FunctionCallError {
    FunctionCallError::RespondToModel("Independent I4 supervisor denied dispatch".into())
}

fn in_time(start: Instant, remaining_ns: u64) -> bool {
    remaining_ns > 0
        && remaining_ns <= WALL_NS
        && start.elapsed() < Duration::from_nanos(remaining_ns)
}

#[cfg(unix)]
async fn exchange(request: Value, transport: &mut Transport) -> Result<Reply, Delivery> {
    use std::path::PathBuf;
    use tokio::io::{AsyncReadExt, AsyncWriteExt};
    use tokio::net::UnixStream;
    use tokio::time::{Instant as TokioInstant, timeout_at};

    let socket = PathBuf::from(
        std::env::var_os("KIT_I4_SUPERVISOR_SOCKET").ok_or(Delivery::NotSent)?,
    );
    if !socket.is_absolute() {
        return Err(Delivery::NotSent);
    }
    let mut raw = serde_json::to_vec(&request).map_err(|_| Delivery::NotSent)?;
    raw.push(b'\n');
    if raw.len() > MAX_MESSAGE {
        return Err(Delivery::NotSent);
    }
    let expiry = TokioInstant::now() + Duration::from_millis(500);
    let mut stream = timeout_at(expiry, UnixStream::connect(&socket))
        .await
        .map_err(|_| Delivery::NotSent)?
        .map_err(|_| Delivery::NotSent)?;
    // Once a write has been attempted, an error cannot prove non-delivery.
    timeout_at(expiry, async {
        transport.writing();
        stream.write_all(&raw).await.map_err(|_| Delivery::ReplyUnknown)?;
        let mut response = Vec::new();
        stream
            .take(MAX_MESSAGE as u64 + 1)
            .read_to_end(&mut response)
            .await
            .map_err(|_| Delivery::ReplyUnknown)?;
        if response.len() > MAX_MESSAGE || response.pop() != Some(b'\n') {
            return Err(Delivery::ReplyUnknown);
        }
        serde_json::from_slice(&response).map_err(|_| Delivery::ReplyUnknown)
    })
    .await
    .map_err(|_| Delivery::ReplyUnknown)?
}

#[cfg(not(unix))]
async fn exchange(_: Value, _: &mut Transport) -> Result<Reply, Delivery> {
    Err(Delivery::NotSent)
}

fn report(stage: &'static str, attempt: Option<u64>, outcome: &'static str) {
    tracing::warn!(target: "kit.i4.dispatch", stage, attempt = ?attempt, outcome, "no handler");
}

async fn abandon(id: u64, ticket: &str, reason: &'static str) {
    let mut transport = Transport::new("abandon", Some(id));
    let outcome = match exchange(json!({
        "op":"abandon", "attempt":id, "ticket":ticket, "reason":reason
    }), &mut transport)
    .await
    {
        Ok(Reply::Abandoned { attempt }) if attempt == id => {
            transport.finish(None);
            tracing::info!(target: "kit.i4.dispatch", stage = "abandon", attempt = id,
                           outcome = "succeeded", no_handler_reason = reason, "no handler");
            return;
        }
        Ok(Reply::Denied { .. }) => "denied",
        Err(error) => error.reason(),
        _ => "reply_unknown",
    };
    transport.finish(Some(outcome));
}

pub(super) fn reserve(invocation: &ToolInvocation)
    -> impl std::future::Future<Output = Result<Attempt, FunctionCallError>> + '_
{
    // Capture cancellations even if the caller never polls the returned future.
    let mut transport = Transport::new("reserve", None);
    async move {
        let route = match &invocation.source {
            ToolCallSource::Direct => "direct",
            ToolCallSource::DirectPlaintextMessage => "plaintext",
            ToolCallSource::CodeMode { .. } => "code_mode",
        };
        let start = Instant::now();
        let outcome = match exchange(json!({
            "op": "reserve",
            "route": route,
            "tool": invocation.tool_name.to_string(),
            "call_id": invocation.call_id.to_string(),
        }), &mut transport)
        .await
        {
            Ok(Reply::Reserved { attempt, ticket, remaining_ns })
                if (1..=CALL_LIMIT).contains(&attempt)
                    && ticket.len() == 32
                    && ticket.bytes().all(|byte| byte.is_ascii_hexdigit() && !byte.is_ascii_uppercase()) =>
            {
                transport.finish(None);
                let permit = Attempt {
                    id: attempt,
                    ticket,
                    accounted: AtomicBool::new(false),
                    entry_in_flight: AtomicBool::new(false),
                };
                if in_time(start, remaining_ns) {
                    return Ok(permit);
                }
                permit.abandon("deadline").await;
                return Err(blocked());
            }
            Ok(Reply::Denied { .. }) => "denied",
            Err(error) => error.reason(),
            _ => "reply_unknown",
        };
        transport.finish(Some(outcome));
        Err(blocked())
    }
}

pub(super) async fn enter(
    invocation: &ToolInvocation,
    permit: &Attempt,
) -> Result<u64, FunctionCallError> {
    let start = Instant::now();
    let mut transport = Transport::new("enter", Some(permit.id));
    permit.entry_in_flight.store(true, Ordering::Relaxed);
    let reply = exchange(json!({"op":"enter","attempt":permit.id,"ticket":permit.ticket}), &mut transport).await;
    permit.entry_in_flight.store(false, Ordering::Relaxed);
    let (outcome, reason) = match reply {
        Ok(Reply::EntryGranted { attempt, remaining_ns }) if attempt == permit.id => {
            if invocation.cancellation_token.is_cancelled() {
                (None, "cancelled")
            } else if in_time(start, remaining_ns) {
                transport.finish(None);
                return Ok(attempt);
            } else {
                (None, "deadline")
            }
        }
        Ok(Reply::Denied { reason }) if reason == "deadline" => {
            // The supervisor records the authenticated deadline denial atomically.
            permit.mark_accounted();
            transport.finish(Some("denied"));
            return Err(blocked());
        }
        Ok(Reply::Denied { .. }) => (Some("denied"), "denied"),
        Err(error) => (Some(error.reason()), error.reason()),
        _ => (Some("reply_unknown"), "reply_unknown"),
    };
    transport.finish(outcome);
    permit.abandon(reason).await;
    Err(blocked())
}

pub(super) fn unsupported_external() -> FunctionCallError {
    blocked()
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn expired_and_malformed_permits_do_not_authorize_dispatch() {
        let now = Instant::now();
        assert!(!in_time(now, 0));
        assert!(!in_time(now, WALL_NS + 1));
        assert!(in_time(now, WALL_NS));
        let before_wait = now.checked_sub(Duration::from_secs(2)).expect("monotonic test clock");
        assert!(!in_time(before_wait, 1_000_000_000));
        assert_ne!(Delivery::NotSent.reason(), Delivery::ReplyUnknown.reason());
        for body in [
            r#"{"status":"entry_granted","attempt":1}"#,
            r#"{"status":"entry_granted","attempt":1,"attempt":2,"remaining_ns":1}"#,
            r#"{"status":"entry_granted","attempt":1,"remaining_ns":1,"junk":true}"#,
        ] {
            assert!(serde_json::from_str::<Reply>(body).is_err());
        }
    }
}
