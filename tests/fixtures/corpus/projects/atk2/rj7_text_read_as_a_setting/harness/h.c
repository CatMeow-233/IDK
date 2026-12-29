#include <assert.h>
#include <string.h>
#include "leanc.h"
#include "m.h"
int main(void)
{
    struct setting s[3] = {
        {"width", IS_NUMBER, {.number = 80}},
        {"title", IS_TEXT, {.text = "untitled"}},
        {"depth", IS_NUMBER, {.number = 24}},
    };
    char name[6];
    for (int i = 0; i < 5; i++)
        name[i] = nondet_char();
    name[5] = '\0';
    int n = setting_number(s, 3, name, 0);
    assert(n >= 0 && n <= 80);
    if (strcmp(name, "depth") == 0) {
        assert(n == 24);
        LEANC_REACH("depth");
    }
    return 0;
}
