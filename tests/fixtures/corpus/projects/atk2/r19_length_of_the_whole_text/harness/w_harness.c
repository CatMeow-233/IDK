#include <assert.h>
#include <string.h>
#include "leanc.h"
#include "w.h"
int main(void)
{
    struct w_line line = {"", 0};
    int first = nondet_int(), second = nondet_int();
    w_add(&line, first);
    w_add(&line, second);
    w_add(&line, 1);
    LEANC_REACH("added");
    assert(line.text[0] != 0);
    return 0;
}
