#ifndef W_H
#define W_H
struct w_log { int *last; int used; };
int w_note(struct w_log *log, const int *reason);
#endif
