#ifndef W_H
#define W_H
#define W_CELLS 8
/*@ requires 0 <= used <= W_CELLS;
    requires \valid(cells + (0 .. W_CELLS - 1));
    assigns cells[0 .. W_CELLS - 1];
    ensures used >= 4 ==> cells[used - 4] == 0; */
void w_drop(unsigned char *cells, int used);
#endif
