#include "w.h"
#include <stdlib.h>
#include <string.h>
int main(void)
{
    struct w_word *head = w_push(0, "a", "bc"), *next = w_push(head, "x", "");
    int wrong = strcmp(head->text, "abc") != 0 || strcmp(next->text, "x") != 0 || next->next != head;
    free(head);
    free(next);
    return wrong;
}
