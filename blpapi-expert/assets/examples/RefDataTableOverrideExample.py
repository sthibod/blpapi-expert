# RefDataTableOverrideExample.py
from __future__ import print_function
from __future__ import absolute_import

import blpapi
from optparse import OptionParser


SECURITY_ERROR = blpapi.Name("securityError")
MESSAGE = blpapi.Name("message")
FIELD_EXCEPTION = blpapi.Name("fieldExceptions")
SEQ_NUMBER = blpapi.Name("sequenceNumber")
SECURITY_DATA = blpapi.Name("securityData")
FIELD_DATA = blpapi.Name("fieldData")
SECURITY = blpapi.Name("security")
FIELD_ID = blpapi.Name("fieldId")
ERROR_INFO = blpapi.Name("errorInfo")

def parseCmdLine():
    parser = OptionParser(description="Retrieve reference data.")
    parser.add_option("-a",
                      "--ip",
                      dest="host",
                      help="server name or IP (default: %default)",
                      metavar="ipAddress",
                      default="localhost")
    parser.add_option("-p",
                      dest="port",
                      type="int",
                      help="server port (default: %default)",
                      metavar="tcpPort",
                      default=8194)
    parser.add_option("-k",
                      "--aik",
                      dest="aik",
                      help="AIK key (default: %default)",
                      metavar="aik",
                      default="")
    parser.add_option("-s",
                      dest="securities",
                      help="securities name (default: IBM US Equity)",
                      metavar="security",
                      action="append",
                      default=[])
    parser.add_option("-f",
                      dest="fields",
                      help="field to subscribe to (default: LAST_PRICE)",
                      metavar="field",
                      action="append",
                      default=[])


    (options, args) = parser.parse_args()

    return options

# process bulk field
def processBulkField(bulkField):
    print ("\tBulk field: %s\n" % bulkField.name() )
    rows = bulkField.numValues()
    for rowCtr in range(rows):
        # access row data
        rowData = bulkField.getValueAsElement(rowCtr)
        # number of columns
        columns = rowData.numElements()
        for colCtr in range(columns):
            # process data
            columnData = rowData.getElement(colCtr)
            print ( "\t\t%s = %s" % (columnData.name(), columnData.getValueAsString()))


def processMessage(msg):
    print("Received response to request " + msg.getRequestId())
    if msg.correlationIds()[0].value():
        cID = msg.correlationIds()[0].value()
    else:
        cID = msg.correlationIds()[0].object()
    print (str(cID) + ":")
    securities = msg.getElement(SECURITY_DATA)
    securityCount = securities.numValues()

    for index in range(securityCount):
        security = securities.getValueAsElement(index)
        secIndex = security.getElement(SEQ_NUMBER).getValueAsInteger()
        securityName = security.getElement(SECURITY).getValueAsString()
        if security.hasElement(SECURITY_ERROR, True):
            print ("Security error for " + securityName)
            print (security.getElement(SECURITY_ERROR))
        else:
            print (securityName + ":")
            if security.hasElement(FIELD_EXCEPTION, True):
                fieldExceptions = security.getElement(FIELD_EXCEPTION)
                fieldExceptionCount = fieldExceptions.numValues()
                # for Python verson prior to 3.x, please use xrange()
                for fIndex in range(fieldExceptionCount):
                    fieldException = fieldExceptions.getValueAsElement(fIndex)
                    errorInfo = fieldException.getElement(ERROR_INFO)
                    errorMessage = ""
                    if errorInfo.hasElement(MESSAGE, True):
                        errorMessage = errorInfo.getElement(MESSAGE).getValueAsString()
                    print ("Field Exception: (" + fieldException.getElement(FIELD_ID).getValueAsString() + \
                           ") " + errorMessage)
            fieldData = security.getElement(FIELD_DATA)
            # long way to get to field data to demostrate field access in fieldData element
            fieldCount = fieldData.numValues()
            if fieldCount > 0:
                for fieldElement in fieldData.elements():
                    # check if field is a bulk field
                    if not fieldElement.isValid():
                        print(fieldElement.name(), "is NULL.")
                    elif (fieldElement.isArray()):
                        # process bulk field
                        processBulkField(fieldElement)
                    else:
                        # field value can be retreive in it's native type
                        # fieldElement.datatype()
                        print ("\t%s = %s" % (fieldElement.name(), fieldElement.getValueAsString()))
        print()


def main():
    global options
    options = parseCmdLine()

    if len(options.aik) == 0:
        print ("Please provide an AIK key")
        return

    # handle default arguments
    if len(options.securities) == 0: 
       options.securities.append ("SPX Index")

    if len(options.fields) == 0:
       options.fields.append("INDX_MEMBERS")

    # Fill SessionOptions
    sessionOptions = blpapi.SessionOptions()
    sessionOptions.setServerHost(options.host)
    sessionOptions.setServerPort(options.port)
    
    # Note: AIK key require SDK version 3.20.1 or later
    sessionOptions.setApplicationIdentityKey(options.aik)

    print("Connecting to %s:%d" % (options.host, options.port))

    # Create a Session
    session = blpapi.Session(sessionOptions)

    # Start a Session
    if not session.start():
        print("Failed to start session.")
        return

    if not session.openService("//blp/refdata"):
        print("Failed to open //blp/refdata")
        return

    refDataService = session.getService("//blp/refdata")
    request = refDataService.createRequest("ReferenceDataRequest")

    # Add securities to request.
    for sec in options.securities:
        request.append("securities", sec)
    

    # Add fields to request. Cash flow is a table (data set) field.
    for fld in options.fields:
        request.append("fields", fld)


    print("Sending Request:", request)
    cid = session.sendRequest(request)

    try:
        # Process received events
        while(True):
            # We provide timeout to give the chance to Ctrl+C handling:
            ev = session.nextEvent(500)
            for msg in ev:
                if cid in msg.correlationIds():
                    # Process the response generically.
                    processMessage(msg)
            # Response completly received, so we could exit
            if ev.eventType() == blpapi.Event.RESPONSE:
                break
    finally:
        # Stop the session
        session.stop()

if __name__ == "__main__":
    print("RefDataExampleWithAIK")
    try:
        main()
    except KeyboardInterrupt:
        print("Ctrl+C pressed. Stopping...")

__copyright__ = """
Copyright 2012. Bloomberg Finance L.P.

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to
deal in the Software without restriction, including without limitation the
rights to use, copy, modify, merge, publish, distribute, sublicense, and/or
sell copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:  The above
copyright notice and this permission notice shall be included in all copies
or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING
FROM, OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS
IN THE SOFTWARE.
"""
