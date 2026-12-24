#ifndef W_H
#define W_H
#define W_CELLS 8
/*@ requires \valid(cells + (0 .. W_CELLS - 1));
    assigns cells[0 .. W_CELLS - 1];
    ensures \forall integer i; 0 <= i < W_CELLS ==> cells[i] == (i == keep ? 1 : 0);
    ensures \result == (0 <= keep < W_CELLS ? 1 : 0); */
int w_keep(unsigned char *cells, int keep);
#endif
