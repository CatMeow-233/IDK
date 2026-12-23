#ifndef TP_H
#define TP_H
#include <stdint.h>
#include <stddef.h>
#define min(a, b) ({ __typeof__(a) _a = (a); __typeof__(b) _b = (b); _a < _b ? _a : _b; })
#define READ_ONCE(x) (*(const volatile __typeof__(x) *)&(x))
#define container_of(ptr, type, member) ((type *)((char *)(ptr) - offsetof(type, member)))
struct descriptor { uint32_t len : 20; uint32_t state : 3; uint32_t last : 1; };
struct queue { unsigned len, state; struct descriptor hw; };
unsigned queue_take(struct queue *q, unsigned want);
#endif
