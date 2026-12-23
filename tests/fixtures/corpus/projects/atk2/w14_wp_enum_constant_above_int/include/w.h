#ifndef W_H
#define W_H
#define W_CELLS 4
/*@ requires 0 <= number <= W_CELLS;
    requires \valid(cells + (0 .. W_CELLS - 1));
    assigns cells[0 .. W_CELLS - 1];
    ensures number >= 1 ==> cells[number - 1] == 0; */
void w_clear(unsigned char *cells, int number);
#endif
