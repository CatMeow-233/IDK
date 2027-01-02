#ifndef W_H
#define W_H
struct w_grid { int m[2][2]; };
/*@ requires \valid(g);
    assigns *g;
    ensures g->m[1][0] == 5; */
void w_start(struct w_grid *g);
#endif
