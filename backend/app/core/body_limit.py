"""Refuses requests that are too large, while they are still arriving.

Checking the size after the upload would be too late: the file would already have filled
the disk.
"""

from contextlib import suppress

from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.core.errors import error_response

SMALL_BODY_BYTES = 1024 * 1024
# Room for the parts of an upload request that are not the file itself.
UPLOAD_OVERHEAD_BYTES = 64 * 1024


class _BodyTooLarge(Exception):
    pass


class BodyLimitMiddleware:
    def __init__(self, app: ASGIApp, upload_path: str, max_upload_bytes: int) -> None:
        self.app = app
        self.upload_path = upload_path
        self.max_upload_bytes = max_upload_bytes

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        is_upload = scope["path"] == self.upload_path
        limit = self.max_upload_bytes + UPLOAD_OVERHEAD_BYTES if is_upload else SMALL_BODY_BYTES

        # Usually the client says the size first, so we can refuse without reading anything.
        declared = dict(scope["headers"]).get(b"content-length", b"")
        if declared.isdigit() and int(declared) > limit:
            await self._refuse(scope, receive, send)
            return

        # But the client can leave the size out, so we also count what really arrives.
        received = 0
        too_large = False
        response_started = False

        async def counting_receive() -> Message:
            nonlocal received, too_large
            message = await receive()
            received += len(message.get("body", b""))
            if received > limit:
                too_large = True
                raise _BodyTooLarge
            return message

        async def guarded_send(message: Message) -> None:
            nonlocal response_started
            if too_large and not response_started:
                return  # Drop the app's own error. We send a clearer one below.
            response_started = True
            await send(message)

        with suppress(_BodyTooLarge):
            await self.app(scope, counting_receive, guarded_send)
        if too_large and not response_started:
            await self._refuse(scope, receive, send)

    async def _refuse(self, scope: Scope, receive: Receive, send: Send) -> None:
        response = error_response(
            413,
            "REQUEST_TOO_LARGE",
            "The file or request is too large.",
            scope.get("state", {}).get("request_id"),
            # The rest of the body is unread, so this connection cannot be reused.
            headers={"Connection": "close"},
        )
        await response(scope, receive, send)
