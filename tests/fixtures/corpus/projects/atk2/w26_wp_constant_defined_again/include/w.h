#ifndef W_H
#define W_H
enum { W_CELLS = 8 };
/*@ requires \valid(cells + (0 .. 3));
    assigns cells[0 .. 3]; */
void w_clear(unsigned char *cells);
#endif
