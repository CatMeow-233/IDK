#include <assert.h>
#include <string.h>
#include <locale.h>
#include "leanc.h"
#include "p.h"
int main(void)
{
    setlocale(LC_ALL, "");
    char t[2];
    for (int i = 0; i < 1; i++) t[i] = nondet_char();
    t[1] = 0;
    int r = is_letter(t);
    LEANC_REACH("called");
    if (t[0] < 0) assert(r == 0);
    return 0;
}
