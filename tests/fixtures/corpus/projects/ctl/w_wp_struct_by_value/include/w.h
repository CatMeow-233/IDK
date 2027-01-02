#ifndef W_H
#define W_H
struct w_box { int *at; int count; };
/*@ requires \valid(at);
    assigns *at;
    ensures \valid(\result.at) && \result.at == at && *at == 5; */
struct w_box w_store(int *at);
#endif
