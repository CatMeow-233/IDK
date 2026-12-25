#ifndef W_H
#define W_H
enum { W_SLOTS = 4 };
struct w_queue {
    unsigned head;
    int slot[W_SLOTS];
    int tail;
};
int w_sum(struct w_queue *queue, unsigned count);
#endif
