# Preserve Send message boundaries and per-packet wire format

Status: Accepted; implemented in Send tickets 01 and 02.
Evidence: [message boundaries](../implementation/send-prefetch-01.md) and
[packet format](../implementation/send-prefetch-02.md).

One Send or Send_with_immediate message remains one transaction segment on one
RTP TP channel, even when its payload spans multiple transport packets or exceeds
the generic transaction-segmentation threshold. CTP accepts only a message whose
payload fits one packet; reject oversized local submissions before reserving
transaction state. Both carriers support zero-length messages as real requests.
This preserves the message boundary presented to the common target executor.

The Send layouts include OFSTETAH. RTP encodes the packet's message offset in
1 KiB units; CTP emits the header with its reserved offset set to zero and ignores
that field on reception. A Send_with_immediate message uses ordinary Send packets
until its final packet, which carries the Send_with_immediate opcode and IMMETAH.
Receive processing validates the complete message and merges the final packet's
Immediate_Data before target execution.

For Send_with_immediate, IMMETAH.TokenValue and Msg_Length are reserved: normalize
them to zero for local output and ignore them on reception, without altering
Write_with_immediate's use of those fields. Use one packet description for size
estimation, encoding and retransmission, extending the current TA header plan and
codecs rather than adding a parallel Send format path.

This narrowly replaces ADR 0024's deferred OFSTETAH policy for the Send operations:
their opcode-defined layout identifies the mandatory extension without requiring
a new presence flag. The shared abstract executor, absence of a functional RQE/CQE
model, and existing malformed-request rejection policy remain in place. A malformed
decodable message must not be restarted from a later tail packet; discard its
remaining packets within the existing assembly context. Missing final packets
retain the existing teardown/stop cleanup boundary, without a new assembly timeout
or transaction-error response protocol.

The new behavior deliberately changes affected Send packet bytes and timing;
legacy missing-offset layouts are not a compatibility mode. These changes do not
authorize unrelated operation layouts or a general transaction service-mode expansion.

Sources: UB Base Specification 2.1.0, Chinese printed pp. 268-270 (sections
7.4.3.1-7.4.3.2), 227 (Table 7-2), 234-237 (sections 7.2.5-7.2.8), 216
(section 6.7.1.1.1), and 405 (Appendix B.2, Note 1). The Chinese ordinary Send
text explicitly limits it to one transaction segment; the English ordinary Send
paragraph omits that limitation, while its Send_with_immediate paragraph expressly
prohibits segmentation and relates that behavior to Send.
