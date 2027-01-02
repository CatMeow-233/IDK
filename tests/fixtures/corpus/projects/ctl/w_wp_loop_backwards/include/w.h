#ifndef W_H
#define W_H
/*@ requires 1 <= count <= 8 && \valid(cells + (0 .. count - 1));
    assigns cells[0 .. count - 1];
    ensures \forall integer k; 0 <= k < count ==> cells[k] == 0; */
void w_clear(int *cells, unsigned count);
#endif
