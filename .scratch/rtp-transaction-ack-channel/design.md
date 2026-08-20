# Dedicated RTP Transaction ACK channel

RTP previously admitted URMA `TA_OPCODE_TRANSACTION_ACK` responses as ordinary
WQE segments on the data TP.  A logical priority queue alone was insufficient:
the response still shared the data TP's reserved PSN order and full in-flight
window.

Each RTP data connection can now lazily create one paired Transaction ACK
connection.  The pair keeps the same nodes, ports, priority, route metrics, and
wire format, but owns a distinct TPN, PSN sequence, send window, congestion
control state, and retransmission state.  Both endpoints discover and reuse the
same pair.  Normal connection-selection queries exclude the control connection.

Within any TP, Transaction ACK segments also have a classification queue ahead
of retransmission and ordinary data.  The main WQE vector remains authoritative
for ownership and PSN order, so this local priority path cannot reorder a shared
reliable stream.  CTP behavior and network VL selection are unchanged.
