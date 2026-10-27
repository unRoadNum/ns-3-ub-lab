# Consume headers during terminal receive

Status: Implemented for RTP, LDST and CTP; see receive-performance implementation records
[01](../implementation/packet-receive-performance-01.md),
[02](../implementation/packet-receive-performance-02.md) and
[03](../implementation/packet-receive-performance-03.md).

RTP and CTP resolve request-dependent extension layouts between parsing stages, but restoring
format calls repeatedly decode and rewrite the same prefix. Terminal RTP and LDST receive already
consume headers before using payload. The switch already gives CTP a transfer copy, which need not
remain a complete wire packet inside the receiving service.

Terminal receive therefore consumes the received Packet progressively through ns-3 RemoveHeader
and the existing format/TA decoders. The remaining packet front represents progress. Owner lookup,
layout selection and validation stay between the same stages. Failure may leave a partially
consumed packet and does not restore headers; it must not complete or erase an outstanding request.
CTP retains carrier checks and the CNP early return before DATA padding/base work. Successful DATA
receive leaves payload without carrier padding, with existing payload/tag ownership preserved.

Observation and forwarding parsers retain their restoring contract and share the existing decoding
mechanics. No extra Packet view, custom offset reader, mandatory metadata, or ns-3 core API is
needed. Existing transfer and asynchronous payload copies remain at their ownership boundaries.

This supersedes the earlier unimplemented read-only-progress draft and the receive path's previous
acceptance of repeated remove/add cycles. Read-only progress and a COW view were considered, but
impose preservation and bookkeeping that terminal receivers do not require. Reuse existing Header
decoding and TA rules under ADRs 0030 and 0031; protocol behavior and wire formats remain unchanged.
