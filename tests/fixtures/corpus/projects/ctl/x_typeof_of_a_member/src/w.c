#include "w.h"
unsigned queue_take(struct queue *q, unsigned want) {
  if (READ_ONCE(q->state) != 1u) return 0;
  unsigned n = min(q->len, want);
  q->len -= n;
  q->hw.len = n & 0xfffffu;
  return n;
}
