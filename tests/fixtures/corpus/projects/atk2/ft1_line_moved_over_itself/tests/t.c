#include "w.h"
#include <string.h>

int main(void)
{
    char line[12] = "abc";
    indent(line, 4);
    return strcmp(line, ">bc") != 0 || strcmp(line + 4, "abc") != 0;
}
