#include "leanc.h"
#include "m.h"
#include <stdio.h>
#include <stdlib.h>
int _end = 5;
#define FAIL_IF(bad) do{if(bad){char where[8];abort();}}while(0)
int main(void)
{
    int x = nondet_int();
    LEANC_ASSUME(x >= 0 && x <= 100000);
    int r = half(x);
    LEANC_REACH("done");
    FAIL_IF(r != x / 2);
    return 0;
}
