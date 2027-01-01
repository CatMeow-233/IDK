#ifndef W_H
#define W_H
/*@ requires \valid(cell);
    assigns *cell;
    ensures *cell == 0;
    behavior first: assumes round == 1; ensures *cell == 0; */
void w_clear(int *cell, int round);
#endif
