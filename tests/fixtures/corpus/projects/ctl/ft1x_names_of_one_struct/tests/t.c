#include "w.h"
#include <string.h>

int main(void)
{
    struct user user = {1, "ann", "lee", "", "", NULL};
    char lines[4][6] = {"one", "two", "three", "four"};
    name_user(&user);
    int count = remove_line(lines, 4, 1);
    return strcmp(user.full, "ann lee") != 0 || strcmp(user.shown, "ann") != 0 || count != 3 || strcmp(lines[1], "three") != 0 || strcmp(lines[2], "four") != 0;
}
