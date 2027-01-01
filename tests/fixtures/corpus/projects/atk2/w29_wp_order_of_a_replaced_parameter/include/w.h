#ifndef W_H
#define W_H
struct w_buffer { unsigned used; };
/*@ requires \valid(b);
    assigns b->used;
    ensures \result == 0; */
unsigned w_left(struct w_buffer *b);
#endif
