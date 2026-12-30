#include "w.h"
int main(void)
{
    struct word last = {.text = "tea"}, first = {.next = &last};
    set_word(&first, "milk", 4);
    return same_word(&first, "tea") != 1 || longest(&first) != 4;
}
