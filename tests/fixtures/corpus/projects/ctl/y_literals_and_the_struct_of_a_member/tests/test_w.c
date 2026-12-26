#include "w.h"
#include <string.h>
int main(void)
{
    struct w_entry entry = {0, "", ""};
    if (w_answer(&entry, "yes") != 3 || strcmp(entry.answer, "yes!") != 0 || w_text_length("abc") != 3)
        return 1;
    w_forget(entry.word);
    return entry.used;
}
