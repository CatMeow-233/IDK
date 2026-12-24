#ifndef W_H
#define W_H
enum w_unit { W_ONE = 1, W_TEN = 10 };
enum w_step { W_STAY, W_UP = W_ONE, W_DOWN = -W_UP };
/*@ requires \valid(cells + (0 .. W_UP));
    assigns cells[0 .. W_UP];
    ensures step == W_UP ==> cells[W_UP] == 1; */
void w_mark(unsigned char *cells, enum w_step step);
#endif
