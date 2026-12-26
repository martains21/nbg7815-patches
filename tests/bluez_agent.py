"""Run under dbus-run-session with dbus-next and a test agent built with STATE set to a private directory."""

import asyncio
import json
import os
from pathlib import Path
import sys

from dbus_next import Message, MessageType
from dbus_next.aio import MessageBus


MAC = "01:23:45:67:89:AB"
DEVICE = "/org/bluez/hci0/dev_01_23_45_67_89_AB"
AGENT = "/org/openwrt/nbg7815"


async def exercise(binary: str, state: Path) -> None:
    """Emulate BlueZ without accessing the system bus, adapter or paired keys."""
    os.environ["DBUS_SYSTEM_BUS_ADDRESS"] = os.environ["DBUS_SESSION_BUS_ADDRESS"]
    bus = await MessageBus().connect()
    await bus.request_name("org.bluez")
    calls = asyncio.Queue()

    def handle(message: Message):
        if message.message_type != MessageType.METHOD_CALL:
            return False
        if message.member == "RegisterAgent":
            assert message.body == [AGENT, "KeyboardDisplay"]
            return Message.new_method_return(message)
        if message.member == "Pair":
            assert message.path == DEVICE
            calls.put_nowait(message)
            return True
        if message.member == "CancelPairing":
            return Message.new_method_return(message)
        return False

    bus.add_message_handler(handle)
    for method, signature, args, kind, value, expected in (
        ("RequestPinCode", "o", [], "pin", "0012", ["0012"]),
        ("RequestPasskey", "o", [], "passkey", "000042", [42]),
        ("RequestConfirmation", "ou", [42], "confirm", "yes", []),
        ("RequestAuthorization", "o", [], "confirm", "yes", []),
        ("DisplayPasskey", "ouq", [42, 0], "display", None, []),
        ("DisplayPinCode", "os", ["000042"], "display", None, []),
        ("RequestConfirmation", "ou", [42], "confirm", "cancel", None),
        ("RequestPasskey", "o", [], "passkey", "1234567", None),
    ):
        child = await asyncio.create_subprocess_exec(binary, "pair", MAC)
        call = await asyncio.wait_for(calls.get(), 4)

        async def ask(target: str):
            return await bus.call(Message(destination=call.sender, path=AGENT, interface="org.bluez.Agent1",
                                          member=method, signature=signature, body=[target, *args]))

        assert (await ask("/org/bluez/hci0/dev_unrelated")).message_type == MessageType.ERROR
        response = asyncio.create_task(ask(DEVICE))
        prompt = state / "prompt"
        for _ in range(100):
            if prompt.exists():
                break
            await asyncio.sleep(.01)
        question, token, address, *code = prompt.read_text().split()
        assert (question, address) == (kind, MAC)
        assert code == (["000042"] if args else [])
        if value:
            for request_id in ("stale", token):
                rpc = await asyncio.create_subprocess_exec(binary, "call", "answer",
                    stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE)
                output, _ = await rpc.communicate(json.dumps({"id": request_id, "value": value}).encode())
                assert json.loads(output)["accepted"]
                if request_id == "stale":
                    assert not response.done()
        reply = await asyncio.wait_for(response, 3)
        if expected is None:
            assert reply.message_type == MessageType.ERROR
            bus.send(Message.new_error(call, "org.bluez.Error.Failed", "Rejected"))
        else:
            assert reply.message_type == MessageType.METHOD_RETURN and reply.body == expected
            bus.send(Message.new_method_return(call))
        assert await asyncio.wait_for(child.wait(), 4) == int(expected is None)
        assert not prompt.exists() and not (state / "reply").exists()
        print(method, "rejected" if expected is None else "ok")
    bus.disconnect()


if __name__ == "__main__":
    asyncio.run(exercise(sys.argv[1], Path(sys.argv[2])))
