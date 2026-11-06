// DORMANT: Forms module component. Inert unless modules.forms is true at runtime. React.lazy-loaded, tree-shaken when unused. Safe to leave dormant.
import { useState, useMemo } from 'react'
import { useForm } from 'react-hook-form'
import { zodResolver } from '@hookform/resolvers/zod'
import * as z from 'zod'
import { Form } from '@/components/ui/form'
import { Button } from '@/components/ui/button'
import { Card, CardContent } from '@/components/ui/card'
import { Loader2, AlertCircle } from 'lucide-react'
import { FormFieldRenderer } from '@/components/forms/FormFieldRenderer'
import { FormSuccess } from '@/components/forms/FormSuccess'
import { ApiError, apiRequest, getApiFieldErrors, getApiPayloadMessage } from '@/hooks/useApi'
import { useFormSchema } from '@/hooks/useFormSchema'
import { useProjectConfig } from '@/hooks/useModules'
import { FORMS_RESOURCE_PATHS } from '@/quickscaleSeam.hooks'
import type { FormFieldSchema } from '@/hooks/useFormSchema'

interface FormRendererProps {
  slug: string
  apiBasePath?: string
}

type FormValues = Record<string, string>

function buildZodSchema(fields: FormFieldSchema[]): z.ZodType<FormValues, FormValues> {
  const shape: Record<string, z.ZodType> = {}
  for (const field of fields) {
    // Honeypot and hidden fields: the visitor cannot fill them, so they
    // never block submission locally; the server's shaped response is
    // their visible error path.
    if (field.name === '_hp_name' || field.field_type === 'hidden') {
      shape[field.name] = z.string().default('')
      continue
    }

    // z.email() and z.url() are string formats but not ZodString instances
    // in zod 4, so select the string rules by field type instead.
    const isStringField = field.field_type !== 'number'
    let schema: z.ZodType

    if (field.field_type === 'email') {
      schema = z.email('Please enter a valid email address')
    } else if (field.field_type === 'url') {
      schema = z.url('Please enter a valid URL')
    } else if (field.field_type === 'number') {
      schema = z
        .string()
        .refine((v) => !isNaN(Number(v)), { message: 'Please enter a valid number' })
    } else {
      schema = z.string()
    }

    const rules = field.validation_rules
    if (rules.min_length !== undefined && isStringField) {
      schema = (schema as z.ZodString).min(
        rules.min_length,
        `Minimum ${rules.min_length} characters`,
      )
    }
    if (rules.max_length !== undefined && isStringField) {
      schema = (schema as z.ZodString).max(
        rules.max_length,
        `Maximum ${rules.max_length} characters`,
      )
    }
    if (rules.regex !== undefined && isStringField) {
      schema = (schema as z.ZodString).regex(new RegExp(rules.regex), 'Invalid format')
    }

    const requiredMessage = `${field.label} is required`
    if (field.required) {
      // Every field schema is string-based, including number (validated by
      // refine), so the same non-blank rule covers a required number too:
      // Number('') is 0 and would otherwise pass the numeric check.
      schema = (schema as z.ZodString).min(1, requiredMessage)
    } else {
      // buildDefaultValues seeds every field with '', so an untouched
      // optional field submits ''. Permit that empty string while still
      // applying the typed, length and regex rules to every non-empty value.
      const typedSchema = schema
      schema = z.string().superRefine((value, ctx) => {
        if (value === '') {
          return
        }
        const result = typedSchema.safeParse(value)
        if (!result.success) {
          for (const issue of result.error.issues) {
            ctx.addIssue({ code: 'custom', message: issue.message })
          }
        }
      })
    }

    shape[field.name] = schema
  }
  // Every field resolves to a string (optional fields are seeded with '' by
  // buildDefaultValues), which z.object's Record<string, unknown> output
  // cannot express without per-field generics.
  return z.object(shape) as unknown as z.ZodType<FormValues, FormValues>
}

function buildDefaultValues(fields: FormFieldSchema[]): FormValues {
  const defaults: FormValues = {}
  for (const field of fields) {
    defaults[field.name] = ''
  }
  return defaults
}

function normalizeApiBasePath(apiBasePath: string): string {
  return apiBasePath.endsWith('/') ? apiBasePath : `${apiBasePath}/`
}

export function FormRenderer({ slug, apiBasePath }: FormRendererProps) {
  const { moduleApiPaths } = useProjectConfig()
  const formsApiBasePath = normalizeApiBasePath(apiBasePath ?? moduleApiPaths.forms)
  const { data: schema, isLoading, isError, error } = useFormSchema(slug, formsApiBasePath)
  const [submitted, setSubmitted] = useState(false)
  const [globalError, setGlobalError] = useState<string | null>(null)

  const zodSchema = useMemo(() => (schema ? buildZodSchema(schema.fields) : z.object({})), [schema])

  const defaultValues = useMemo(() => (schema ? buildDefaultValues(schema.fields) : {}), [schema])

  const form = useForm<FormValues>({
    resolver: zodResolver(zodSchema),
    defaultValues,
    values: defaultValues,
  })

  const {
    handleSubmit,
    setError,
    formState: { isSubmitting },
  } = form

  async function onSubmit(data: FormValues) {
    setGlobalError(null)
    try {
      // The shared client parses the one QuickScale error shape
      // ({"error": {"code", "message", "fields"}}) and throws ApiError.
      await apiRequest(`${formsApiBasePath}${FORMS_RESOURCE_PATHS.submit(slug)}`, {
        method: 'POST',
        body: JSON.stringify(data),
      })

      if (schema?.redirect_url) {
        window.location.assign(schema.redirect_url)
      } else {
        setSubmitted(true)
      }
    } catch (caught) {
      if (caught instanceof ApiError) {
        const fieldErrors = getApiFieldErrors(caught)
        const entries = Object.entries(fieldErrors)
        if (entries.length > 0) {
          // A server field the rendered form cannot show an error on — a
          // form field added after the schema was cached, or a hidden field
          // with no message outlet — becomes a global error instead.
          const renderedFields = new Set(
            (schema?.fields ?? [])
              .filter(
                (field) => field.is_active && field.field_type !== 'hidden',
              )
              .map((field) => field.name),
          )
          const globalMessages: string[] = []
          for (const [fieldName, messages] of entries) {
            if (fieldName !== 'non_field_errors' && renderedFields.has(fieldName)) {
              setError(fieldName as keyof FormValues, { message: messages.join(', ') })
              continue
            }
            globalMessages.push(
              ...messages.map((message) =>
                fieldName === 'non_field_errors' ? message : `${fieldName}: ${message}`,
              ),
            )
          }
          if (globalMessages.length > 0) {
            setGlobalError(globalMessages.join(', '))
          }
          return
        }

        setGlobalError(
          getApiPayloadMessage(caught.data) ??
            'An unexpected error occurred. Please try again.',
        )
        return
      }

      setGlobalError('Network error. Please check your connection and try again.')
    }
  }

  function handleReset() {
    setSubmitted(false)
    form.reset(defaultValues)
  }

  if (isLoading) {
    return (
      <div className="flex items-center justify-center py-12">
        <Loader2 className="h-8 w-8 animate-spin text-muted-foreground" />
      </div>
    )
  }

  if (isError || !schema) {
    return (
      <Card>
        <CardContent className="flex items-center gap-3 py-8 text-destructive">
          <AlertCircle className="h-5 w-5 flex-shrink-0" />
          <p>{error?.message ?? 'Failed to load form. Please try again.'}</p>
        </CardContent>
      </Card>
    )
  }

  if (submitted) {
    return <FormSuccess message={schema.success_message} onReset={handleReset} />
  }

  const activeFields = schema.fields.filter((f) => f.is_active).sort((a, b) => a.order - b.order)

  return (
    <div className="space-y-4">
      {schema.description && <p className="text-muted-foreground">{schema.description}</p>}
      {globalError && (
        <div className="flex items-center gap-2 rounded-md border border-destructive/50 bg-destructive/10 px-4 py-3 text-sm text-destructive">
          <AlertCircle className="h-4 w-4 flex-shrink-0" />
          <p>{globalError}</p>
        </div>
      )}
      <Form {...form}>
        <form onSubmit={handleSubmit(onSubmit)} className="space-y-4">
          <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
            {activeFields.map((field) => (
              <FormFieldRenderer
                key={field.name}
                field={field}
                control={form.control}
                disabled={isSubmitting}
              />
            ))}
          </div>
          <Button type="submit" disabled={isSubmitting} className="w-full sm:w-auto">
            {isSubmitting && <Loader2 className="mr-2 h-4 w-4 animate-spin" />}
            {isSubmitting ? 'Submitting...' : 'Submit'}
          </Button>
        </form>
      </Form>
    </div>
  )
}
