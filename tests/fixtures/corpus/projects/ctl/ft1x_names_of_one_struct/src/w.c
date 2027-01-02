#include "w.h"
#include <string.h>

void name_user(struct user *user)
{
    strcpy(user->full, user->first);
    if (user->last[0] != '\0') {
        strcat(user->full, " ");
        strncat(user->full, user->last, sizeof user->last);
    }
    strncpy(user->shown, user->first, sizeof user->shown - 1);
    user->shown[sizeof user->shown - 1] = '\0';
}

int remove_line(char lines[4][6], int count, int at)
{
    for (int i = at; i + 1 < count; i++)
        strcpy(lines[i], lines[i + 1]);
    return count - 1;
}
