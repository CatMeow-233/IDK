#include "w.h"
#include <string.h>
int main(void)
{
    struct w_team team = {{{"", NULL}, {"", NULL}, {"", NULL}}, "onward", NULL, 0};
    return !w_join(&team, "Ada") || !w_join(&team, "Bob") || strcmp(team.first->next->name, "Ada") != 0;
}
