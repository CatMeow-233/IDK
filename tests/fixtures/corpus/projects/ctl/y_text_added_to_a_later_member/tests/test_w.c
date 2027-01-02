#include "w.h"
#include <string.h>
int main(void)
{
    struct w_person person = {"17", "B", "Ada"};
    w_add(&person, "o");
    return strcmp(person.nick, "Bo") != 0;
}
