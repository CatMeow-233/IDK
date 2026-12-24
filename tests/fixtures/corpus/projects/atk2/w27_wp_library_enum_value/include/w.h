#ifndef W_H
#define W_H
#include <netinet/in.h>
/*@ requires kind == 1 || kind == 2;
    assigns \nothing;
    ensures \result == 256; */
int w_protocols(int kind);
#endif
