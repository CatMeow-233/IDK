#ifndef W_H
#define W_H
/*@ requires \valid(at) && 0 <= i <= 1000;
    assigns *at;
    ensures **at == i; */
void w_box(int **at, int i);
#endif
