#include <assert.h>
#include <stddef.h>
#include "leanc.h"
#include "m.h"

int main(void)
{
    int a = nondet_int(), b = nondet_int();
    LEANC_ASSUME(a >= 0 && a < 1000 && b >= 0 && b < 1000);
    struct node left = {a, NULL, NULL}, right = {b, NULL, NULL}, root = {1, &left, &right};
    int got = height_of(&root);
    LEANC_REACH("made");
    assert(got == 2);
    return 0;
}
