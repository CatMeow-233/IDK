#include <stdio.h>
#include <string.h>
#include "w.h"
int main(void)
{
    char line[] = "two words", word[] = "one";
    printf("%s\n", w_name(7));
    return w_cut(line) == 3 && strcmp(line, "two") == 0 && w_cut(word) == 3 && strcmp(w_name(2), "error") == 0 ? 0 : 1;
}
