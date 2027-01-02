#include <stdlib.h>
#include <string.h>
#include "letters.h"

int main(void)
{
    char *text = NULL;
    if (!letters_first(2, &text)) {
        return 1;
    }
    int wrong = strcmp(text, "ab") != 0;
    free(text);
    return wrong;
}
