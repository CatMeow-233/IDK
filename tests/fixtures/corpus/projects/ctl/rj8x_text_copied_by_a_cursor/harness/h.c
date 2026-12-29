#include <assert.h>
#include <string.h>
#include "leanc.h"
#include "m.h"
int main(void)
{
    char text[5], out[5];
    for (int i = 0; i < 4; i++)
        text[i] = nondet_char();
    text[4] = '\0';
    assert(copy_text(out, text) == (int)strlen(text));
    assert(strcmp(out, text) == 0);
    if (text[0] != '\0' && text[1] != '\0' && text[2] != '\0' && text[3] != '\0')
        LEANC_REACH("four letters");
    return 0;
}
