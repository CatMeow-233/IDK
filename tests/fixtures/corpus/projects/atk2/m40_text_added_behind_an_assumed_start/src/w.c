#include "w.h"
#include <string.h>
int w_open(struct w_cursor *to, char *at)
{
    to->at = at;
    return at != NULL;
}
int w_add(struct w_cursor *to, const char *text)
{
    strcat(to->at, text);
    return 1;
}
