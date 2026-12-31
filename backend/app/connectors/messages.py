from app.connectors.http import call


async def send_email(to: str, subject: str, body: str, key: str) -> dict:
    mail = {"to": to, "subject": subject, "body": body}
    return await call("mail", "POST", "/send", json=mail, idempotency_key=key)


async def post_message(channel: str, text: str, key: str) -> dict:
    message = {"channel": channel, "text": text}
    return await call("chat", "POST", "/messages", json=message, idempotency_key=key)
