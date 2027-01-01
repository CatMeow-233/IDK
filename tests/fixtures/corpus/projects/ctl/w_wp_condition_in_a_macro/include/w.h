#ifndef W_H
#define W_H
#define W_INDEX(i, n) 0 <= (i) < (n) && (n) <= 8
/*@ requires 1 <= count <= 20 && \valid_read(cells + (0 .. count - 1));
    assigns \nothing;
    ensures (\exists integer i; W_INDEX(i, count) && cells[i] == value) ==> \result == 1; */
int w_holds(const int *cells, int count, int value);
#endif
