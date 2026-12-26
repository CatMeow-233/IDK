#include "w.h"
#include <string.h>
int main(void)
{
    struct w_person person = {"7", "", "Ada"};
    w_name(&person, "A", "da");
    return strcmp(person.nick, "Ada") != 0;
}
