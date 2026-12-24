#ifndef W_H
#define W_H
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <wchar.h>
extern int w_last;
/*@ requires 0 <= a <= 10;
    assigns w_last;
    ensures \result == 1; */
int w_keep(int a);
#endif
