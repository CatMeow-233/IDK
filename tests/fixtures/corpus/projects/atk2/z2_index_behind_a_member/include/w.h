#ifndef W_H
#define W_H
struct w_box {
    int cell[4];
    int owner;
};
int w_put(struct w_box *box, unsigned slot, int value);
#endif
