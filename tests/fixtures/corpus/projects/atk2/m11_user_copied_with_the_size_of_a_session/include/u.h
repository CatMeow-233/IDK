#ifndef U_H
#define U_H
#include <stddef.h>
#include <stdbool.h>
struct queue { char *slot; size_t head, used, size; };
struct session { int id; char user[12]; struct queue *in, *out; struct session *peer; const char *state; unsigned errors : 4; bool open; int sent; };
void queue_init(struct queue *q, char *slot, size_t size);
bool queue_put(struct queue *q, char c);
bool queue_get(struct queue *q, char *c);
void session_login(struct session *s, const struct session *from);
int session_run(struct session *s, const char *in, size_t n);
size_t session_flush(struct session *s, char *wire, size_t room);
int session_check(const struct session *s);
#endif
