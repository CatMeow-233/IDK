#include "m.h"
#include <string.h>
int main(void){struct message m={1,2,3},o;uint8_t b[sizeof m];memcpy(b,&m,sizeof m);return message_read(b,sizeof b,&o)||o.id!=3;}
