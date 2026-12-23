#include <assert.h>
#include <string.h>

#include "leanc.h"
#include "dispatch.h"

int main(void)
{
    char name[6];
    for (int i = 0; i < 5; i++) {
        name[i] = nondet_char();
    }
    name[5] = '\0';
    int a = nondet_int();
    int b = nondet_int();
    int out = 0;

    int rc = dispatch_run(name, a, b, &out);
    LEANC_REACH("after_call");
    if (strcmp(name, "max") == 0) {
        LEANC_REACH("max");
        assert(rc == 0 && out >= a && out >= b && (out == a || out == b));
    } else if (strcmp(name, "min") == 0) {
        LEANC_REACH("min");
        assert(rc == 0 && out <= a && out <= b && (out == a || out == b));
    } else if (strcmp(name, "first") == 0) {
        LEANC_REACH("first");
        assert(rc == 0 && out == a);
    } else {
        LEANC_REACH("unknown");
        assert(rc == DISPATCH_UNKNOWN && out == 0);
    }
    return 0;
}
