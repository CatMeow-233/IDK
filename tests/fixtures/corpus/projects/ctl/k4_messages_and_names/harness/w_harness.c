#include <assert.h>
#include <string.h>
#include "leanc.h"
#include "w.h"
int main(void)
{
    char line[5];
    for (int i = 0; i < 4; i++)
        line[i] = nondet_char();
    line[4] = 0;
    int level = nondet_int();
    int length = w_cut(line);
    const char *name = w_name(level);
    LEANC_REACH("called");
    assert(length == (int)strlen(line) && strchr(line, ' ') == 0);
    assert((level != 1 || strcmp(name, "warning") == 0) && name[0] != 0);
    return 0;
}
