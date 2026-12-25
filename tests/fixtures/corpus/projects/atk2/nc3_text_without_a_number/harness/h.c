#include <assert.h>
#include <string.h>
#include "leanc.h"
#include "p.h"
int main(void)
{
    char t[4];
    for (int i = 0; i < 3; i++) t[i] = nondet_char();
    t[3] = 0;
    int r = read_port(t);
    LEANC_REACH("called");
    if (t[0] == 0) assert(r == -1);
    if (t[0] == '7' && t[1] == 0) assert(r == 7);
    return 0;
}
