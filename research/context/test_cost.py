import pytest

from research.context.cost import (
    decode_local,
    decode_tagged,
    encode_local,
    encode_tagged,
    handle_set_digest,
    sorted_handles,
    wire,
)


def test_handle_encodings_preserve_payload_and_source() -> None:
    first = "s_0000000000000000000000"
    second = "s_1111111111111111111111"
    source = {"text": first, "next": f"c_{second}@5:hash"}
    payload = {
        "symbols": [
            {
                "h": second,
                "parent": {"h": first},
                "children": [{"h": second}],
                "class_peers": [{"h": first}],
                "callers": [[first, "caller", 0, 3, [[0, 4]]], [None, "unknown"]],
                "src": source,
            }
        ],
        "continuations": [{"h": first, "src": source}],
        "coverage": {"source_shortened": [second]},
    }
    local = encode_local(payload)
    assert local["handles_by_index"] == [second, first]
    assert local["symbols"][0]["callers"] == [[1, "caller", 0, 3, [[0, 4]]], [None, "unknown"]]
    assert local["symbols"][0]["class_peers"] == [{"h": 1}]
    assert local["symbols"][0]["src"] == source
    assert local["continuations"][0]["src"] == source
    assert local["coverage"]["source_shortened"] == [0]
    assert wire(decode_local(local)) == wire(payload)

    handles = sorted_handles([second, first])
    ids = {handle: position for position, handle in enumerate(handles)}
    tagged = encode_tagged(payload, ids, handle_set_digest(handles))
    assert tagged["symbols"][0]["h"] == 1
    assert wire(decode_tagged(tagged, reversed(handles))) == wire(payload)
    with pytest.raises(ValueError, match="Handle set digest mismatch"):
        decode_tagged(tagged, [second, "s_2222222222222222222222"])


@pytest.mark.parametrize("alias", [-1, True, 2, "0"])
def test_invalid_alias_is_rejected(alias: object) -> None:
    handles = ("s_0000000000000000000000", "s_1111111111111111111111")
    body = {"symbols": [{"h": alias}]}
    with pytest.raises(ValueError, match="Invalid handle alias"):
        decode_local({**body, "handles_by_index": list(handles)})
    with pytest.raises(ValueError, match="Invalid handle alias"):
        decode_tagged({**body, "sorted_handle_set_digest": handle_set_digest(handles)}, handles)
