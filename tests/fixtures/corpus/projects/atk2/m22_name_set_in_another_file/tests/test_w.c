#include "w.h"
#include <string.h>
int main(void)
{
    struct w_person person = {"7", "", "Ada"};
    w_name(&person, "Bo");
    return strcmp(person.nick, "Bo") != 0;
}
