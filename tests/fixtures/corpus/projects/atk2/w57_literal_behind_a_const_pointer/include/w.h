#ifndef W_H
#define W_H
struct frame { int kind; int length; };
static struct frame *const frame = &(struct frame){1, 0};
/*@ requires \valid(frame); assigns frame->kind; ensures \result == 2; */
int w_mark(void);
#endif
