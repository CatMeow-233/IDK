#ifndef W_H
#define W_H
struct frame { int kind; int length; };
struct link { struct frame *frame; int length; };
static const struct link link = (struct link){&(struct frame){1, 0}, 3};
/*@ requires \valid(link.frame); assigns link.frame->kind; ensures \result == 2; */
int w_mark(void);
#endif
