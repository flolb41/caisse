from django.contrib import admin

from .models import Member, MemberContribution, MemberLedgerEntry, MemberPayment, Visitor, VisitorVisit

admin.site.register(Member)
admin.site.register(MemberLedgerEntry)
admin.site.register(MemberContribution)
admin.site.register(MemberPayment)
admin.site.register(Visitor)
admin.site.register(VisitorVisit)
