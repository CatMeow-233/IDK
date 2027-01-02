#include "w.h"
#include <string.h>

void indent(char *line, size_t by)
{
    strcpy(line + by, line);
    line[0] = '>';
}
