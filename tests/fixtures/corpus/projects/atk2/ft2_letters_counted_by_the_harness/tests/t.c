#include "w.h"
#include <string.h>

static size_t letters;

void send_letters(const char *text, size_t count)
{
    letters += text[0] != '\0' ? count : 0;
}

int main(void)
{
    char text[] = "a ";
    mark_spaces(text, 2);
    return strcmp(text, "a_") != 0 || letters != 1;
}
