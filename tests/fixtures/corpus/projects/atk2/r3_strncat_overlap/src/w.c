#include "w.h"
#include <string.h>
int w_repeat(char *line)
{
    strncat(line, line + 4, 4);
    return (int)strlen(line);
}
