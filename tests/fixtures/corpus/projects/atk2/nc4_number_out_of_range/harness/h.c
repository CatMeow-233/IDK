#include <assert.h>
#include <string.h>
#include "leanc.h"
#include "p.h"
int main(void)
{
    char t[21];
    for (int i = 0; i < 20; i++) {
        t[i] = nondet_char();
        LEANC_ASSUME(t[i] >= '1' && t[i] <= '9');
    }
    t[20] = 0;
    int r = read_port(t);
    LEANC_REACH("called");
    assert(r == -1);
    return 0;
}
