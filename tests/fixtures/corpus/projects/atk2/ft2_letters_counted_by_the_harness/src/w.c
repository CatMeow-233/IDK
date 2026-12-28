#include "w.h"

void mark_spaces(char *text, size_t length)
{
    for (size_t i = 1; i < length; i++) {
        if (text[i] == ' ')
            text[i] = '_';
        send_letters(text, 1);
    }
}
