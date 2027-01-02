#include <assert.h>
#include <string.h>
#include <stdlib.h>
#include "leanc.h"
#include "p.h"
int main(void)
{
    char t[7];
    for (int i = 0; i < 6; i++) t[i] = nondet_char();
    t[6] = 0;
    char name[NAME];
    int value = 0;
    int r = read_setting(name, &value, t);
    LEANC_REACH("called");
    assert(r == -1 || (r >= 1 && r < NAME && name[r] == 0 && name[0] >= 'A' && name[0] <= 'Z'));
    if (r >= 1) assert(value >= -100 && value <= 100);
    if (t[0] == ' ' && t[1] == 'a' && t[2] == '=' && t[3] == '-' && t[4] == '7' && t[5] == 0)
        assert(r == 1 && name[0] == 'A' && value == atoi(t + 3));
    if (t[0] == 'n' && t[1] == '=' && t[2] == '0' && t[3] == 'x' && t[4] == 'f' && t[5] == 0)
        assert(value == 15);
    if (t[0] == 'n' && t[1] == '=' && t[2] == 0)
        assert(r == -1);
    return 0;
}
