#include <assert.h>
#include "leanc.h"
#include "w.h"
int main(void)
{
    char line[7]; for (int i = 0; i < 7; i++) line[i] = nondet_char();
    size_t length = nondet_size_t(); LEANC_ASSUME(length <= sizeof line);
    struct contact ann = {.name = "ann", .age = 31}, c = {.next = &ann};
    int ages[3] = {20, 30, 40};
    int ok = parse_contact(&c, line, length);
    int top = oldest(&c);
    LEANC_REACH("end");
    assert(top >= 31 && (ok || top == 31) && median(ages, 3) == 30);
    return 0;
}
