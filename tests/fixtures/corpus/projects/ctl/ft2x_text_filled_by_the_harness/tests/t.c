#include "w.h"
#include <string.h>

int main(void)
{
    char text[] = "a b c";
    mark_spaces(text, 5);
    return strcmp(text, "a_b_c") != 0;
}
