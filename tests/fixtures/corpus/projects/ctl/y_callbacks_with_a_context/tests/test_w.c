#include "w.h"
#include <string.h>
int main(void)
{
    struct w_names names = {{"Ada", "Bo"}, 2};
    struct w_line line = {"", 0};
    return w_join(&line, &names) != 2 || strcmp(line.text, "Ada,Bo,") != 0;
}
