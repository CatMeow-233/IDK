#include "w.h"
#include <stdio.h>
#include <string.h>
int w_repeat(char *word, size_t size)
{
    return snprintf(word, size, "%s%s", word, word);
}
